// The AI data consent on screen (R269 web). `AiConsentHost` is the one-time sheet ("Your content and AI") over whatever page asked; `AiConsentSettings` is the same text with the status and
// "Withdraw permission" (Settings). Logic and state: lib/aiConsent.ts (pure, tested) and lib/aiConsentApi.ts (the page's instance). Nothing is ticked beforehand; "Not now" is as easy to reach as
// "Agree and continue" and sends nothing; Escape, the scrim and the close button are all "Not now".
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { PIcon } from "../PlayerIcons";
import { Sheet } from "../ui";
import { Button } from "../ui/Button";
import { aiConsent } from "../../lib/aiConsentApi";
import { agreedDate, providerNames, shownProviders } from "../../lib/aiConsent";
import type { ConsentSnapshot } from "../../lib/aiConsent";
import { siteUrl } from "../../lib/links";
import { useLocale } from "../../lib/useLocale";

/** The page's consent state; redraws when it changes. */
export function useAiConsent(): ConsentSnapshot {
  return useSyncExternalStore(aiConsent.subscribe, aiConsent.snapshot, aiConsent.snapshot);
}

type Mode = "first" | "settings";

function Content({ mode, snap }: { mode: Mode; snap: ConsentSnapshot }) {
  const { t, locale } = useLocale();
  const [open, setOpen] = useState(false);
  const providers = shownProviders(snap.status, t);
  const privacy = snap.status?.privacyUrl ?? siteUrl("/privacy", locale);
  const working = snap.phase.kind === "working";
  const date = snap.granted ? agreedDate(snap.status?.consentedAt, locale) : null;
  return (
    <>
      {mode === "settings" && (
        <div className={`aic-status${snap.granted ? " is-on" : ""}`} role="status">
          <PIcon name={snap.granted ? "check" : "info"} size={22} />
          <div>
            <strong>{t(snap.granted ? "settings.ai_on" : "settings.ai_off")}</strong>
            {snap.granted ? (date ? <span>{t("settings.ai_agreed_on", { date })}</span> : null) : <span>{t("settings.ai_not_agreed")}</span>}
          </div>
        </div>
      )}
      <p>{t("consent.ai_what")}</p>
      <p>{t("consent.ai_who", { names: providerNames(providers, t) })}</p>
      <button type="button" className="aic-toggle" aria-expanded={open} aria-controls="aic-providers" onClick={() => setOpen((v) => !v)}>
        {t("consent.ai_details")}<PIcon name="chevron" size={18} />
      </button>
      {open && (
        <dl id="aic-providers" className="aic-providers">
          {providers.map((p) => <div key={p.id}><dt>{p.name}</dt><dd>{p.what}</dd></div>)}
        </dl>
      )}
      <p>{t("consent.ai_why")}</p>
      <p>{t("consent.ai_control")}</p>
      <a className="aic-link" href={privacy} target="_blank" rel="noopener noreferrer">{t("consent.ai_privacy_link")}<span className="sr-only-vmk"> {t("consent.ai_new_tab")}</span></a>
      {snap.phase.kind === "failed" && <div className="notice notice-bad" role="alert"><p>{t(snap.phase.key)}</p></div>}
      {working && <span className="sr-only-vmk" role="status">{t("consent.ai_working")}</span>}
    </>
  );
}

/** The first-use sheet: shown while the page's consent controller is asking. Mounted once on every page that sends the person's content to AI services. */
export function AiConsentHost() {
  const { t } = useLocale();
  const snap = useAiConsent();
  useEffect(() => aiConsent.attachHost(), []);
  const working = snap.phase.kind === "working";
  const notNow = useStable(() => { if (!working) aiConsent.decide(false); });
  if (!snap.asking) return null;
  const agree = async () => { if (await aiConsent.agree()) aiConsent.decide(true); };
  return (
    <Sheet title={t("consent.ai_title")} onClose={notNow} labelledBy="aic-title">
      <div className="aic" data-testid="ai-consent-sheet">
        <Content mode="first" snap={snap} />
        <div className="aic-actions">
          <Button variant="primary" busy={working} onClick={() => void agree()}>{working ? t("consent.ai_working") : t("consent.ai_agree")}</Button>
          <Button variant="line" disabled={working} onClick={notNow}>{t("consent.ai_not_now")}</Button>
        </div>
      </div>
    </Sheet>
  );
}

/** The same text with the status and "Withdraw permission" (Settings). Withdrawing asks in the sheet itself (no browser dialog). */
export function AiConsentSettings({ onClose }: { onClose: () => void }) {
  const { t } = useLocale();
  const snap = useAiConsent();
  const [confirm, setConfirm] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const first = useRef(true);
  const working = snap.phase.kind === "working";
  useEffect(() => { void aiConsent.refresh(); return () => aiConsent.clearFailure(); }, []);
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    box.current?.querySelector<HTMLElement>(confirm ? "[data-cancel]" : "[data-primary-action]")?.focus();   // the confirmation opens on Cancel; going back returns to the button that opened it
  }, [confirm]);
  // Escape and the scrim: from the confirmation they go back one step; otherwise the sheet closes
  const close = useStable(() => { if (working) return; if (confirm) setConfirm(false); else onClose(); });
  const withdraw = async () => { await aiConsent.withdraw(); setConfirm(false); };   // a failure stays visible as the line in the sheet
  return (
    <Sheet title={t("settings.ai_title")} onClose={close} labelledBy="aic-title">
      <div className="aic" data-testid="ai-consent-settings" ref={box}>
        {confirm ? (
          <div className="aic-confirm">
            <h3 className="h2" style={{ fontSize: "var(--fs-title3)" }}>{t("settings.ai_withdraw_title")}</h3>
            <p>{t("settings.ai_withdraw_message")}</p>
            <div className="aic-actions">
              <Button variant="line" onClick={() => setConfirm(false)} disabled={working} data-cancel="">{t("settings.cancel")}</Button>
              <Button variant="danger" busy={working} onClick={() => void withdraw()}>{working ? t("consent.ai_working") : t("settings.ai_withdraw")}</Button>
            </div>
          </div>
        ) : (
          <>
            <Content mode="settings" snap={snap} />
            <div className="aic-actions">
              {snap.granted
                ? <Button variant="line" className="aic-danger" disabled={working} onClick={() => setConfirm(true)} data-primary-action="">{t("settings.ai_withdraw")}</Button>
                : <Button variant="primary" busy={working} onClick={() => void aiConsent.agree()}>{working ? t("consent.ai_working") : t("consent.ai_agree_settings")}</Button>}
              <Button variant="line" onClick={close}>{t("gen.close")}</Button>
            </div>
          </>
        )}
      </div>
    </Sheet>
  );
}

/** A callback with a stable identity that always runs the latest function: the Sheet re-subscribes (and moves focus) whenever its onClose changes. */
function useStable(fn: () => void): () => void {
  const ref = useRef(fn);
  ref.current = fn;
  return useCallback(() => ref.current(), []);
}
