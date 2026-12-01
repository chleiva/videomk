// R351: the photo time and place question. `PhotoMetaHost` is the one-time sheet before the first upload with time or place data (equal "Allow" and "Not now", nothing pre-ticked, not a trap:
// Escape, the scrim and the close button are "Not now"). `PhotoMetaRow` is the Settings switch with the withdraw path. Logic: lib/consents.ts (pure, tested), instance: lib/consentsApi.ts.
import { useCallback, useEffect, useRef, useSyncExternalStore } from "react";
import { Sheet } from "../ui";
import { Button } from "../ui/Button";
import { consents } from "../../lib/consentsApi";
import { siteUrl } from "../../lib/links";
import { useLocale } from "../../lib/useLocale";

export function useConsents() { return useSyncExternalStore(consents.subscribe, consents.snapshot, consents.snapshot); }

function useStable(fn: () => void): () => void { const ref = useRef(fn); ref.current = fn; return useCallback(() => ref.current(), []); }

export function PhotoMetaText() {
  const { t, locale } = useLocale();
  return (
    <>
      <p><strong>{t("consent.photo_ask")}</strong></p>
      <p>{t("consent.photo_why")}</p>
      <p>{t("consent.photo_not")}</p>
      <p>{t("consent.photo_works")}</p>
      <a className="aic-link" href={siteUrl("/privacy", locale)} target="_blank" rel="noopener noreferrer">{t("consent.ai_privacy_link")}<span className="sr-only-vmk"> {t("consent.ai_new_tab")}</span></a>
    </>
  );
}

/** Mounted once on every page that adds photos or videos. */
export function PhotoMetaHost() {
  const { t } = useLocale();
  const snap = useConsents();
  useEffect(() => consents.attachHost(), []);
  const working = snap.phase.kind === "working";
  const notNow = useStable(() => { if (!working) void consents.answer(false); });
  if (!snap.asking) return null;
  return (
    <Sheet title={t("consent.photo_title")} onClose={notNow} labelledBy="aic-title">
      <div className="aic" data-testid="photo-meta-sheet">
        <PhotoMetaText />
        {snap.phase.kind === "failed" && <div className="notice notice-bad" role="alert"><p>{t(snap.phase.key)}</p></div>}
        <div className="aic-actions">
          <Button variant="primary" busy={working} onClick={() => void consents.answer(true)}>{working ? t("consent.ai_working") : t("consent.photo_allow")}</Button>
          <Button variant="primary" disabled={working} onClick={notNow}>{t("consent.ai_not_now")}</Button>
        </div>
      </div>
    </Sheet>
  );
}

/** Loads the consents once signed in and records the sign-in line (Terms and age) for a person who just passed it. Renders nothing. */
export function ConsentBoot() {
  useEffect(() => {
    let live = true;
    void import("../../lib/auth").then(({ getTokensIfAvailable }) => getTokensIfAvailable()).then(async (tk) => {
      if (!live || !tk) return;
      await consents.refresh();
      await consents.flushTerms();
    }).catch(() => {});
    return () => { live = false; };
  }, []);
  return null;
}
