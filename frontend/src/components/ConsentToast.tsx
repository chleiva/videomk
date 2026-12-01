// R350: the small storage notice at the bottom of the web app. Informs (nothing non-essential is stored today); asks only if lib/consentNotice.ts lists a category.
import React, { useEffect, useState } from "react";
import { siteUrl } from "../lib/links";
import type { Locale } from "../lib/i18n";
import { useLocale } from "../lib/useLocale";
import { asksForChoice, saveChoice, shouldShowNotice } from "../lib/consentNotice";
import type { ConsentChoice } from "../lib/consentNotice";

export function ConsentNotice({ t, privacyHref, ask, onChoose }: { t: (k: string) => string; privacyHref: string; ask: boolean; onChoose: (c: ConsentChoice) => void }) {
  return (
    <section className="consent-note" role="region" aria-labelledby="consent-note-title" aria-describedby="consent-note-body" data-testid="consent-notice">
      <p id="consent-note-title" className="consent-note-title">{t("consent.title")}</p>
      <p id="consent-note-body" className="consent-note-body">
        {t("consent.body")}{" "}
        <a href={privacyHref}>{t("consent.privacy")}</a>
      </p>
      <div className="consent-note-actions">
        {ask ? (
          <>
            <button type="button" className="btn btn-tonal" onClick={() => onChoose("necessary_only")}>{t("consent.reject")}</button>
            <button type="button" className="btn btn-tonal" onClick={() => onChoose("accepted_all")}>{t("consent.accept")}</button>
          </>
        ) : (
          <button type="button" className="btn btn-tonal" onClick={() => onChoose("acknowledged")}>{t("consent.ok")}</button>
        )}
      </div>
    </section>
  );
}

export default function ConsentToast({ locale: fixedLocale }: { locale?: Locale }) {
  const { t, locale } = useLocale(fixedLocale);
  const [open, setOpen] = useState(false);
  useEffect(() => { setOpen(shouldShowNotice()); }, []);
  if (!open) return null;
  return <ConsentNotice t={t} privacyHref={siteUrl("/privacy", locale)} ask={asksForChoice()} onChoose={(c) => { saveChoice(c); setOpen(false); }} />;
}
