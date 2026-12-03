// "Get the app" for the screens a free web account meets (R443; docs/WEB_FREE_LOCK_R443.md). It says only what is true today:
//  - a store badge for a store that is live (lib/stores.ts: the build knows its page), the official artwork when it was supplied, a plain text button when it was not (never a home-made badge);
//  - a QR code (drawn in the browser, lib/qr.ts) that opens the store page, or the site's home when both stores are live; shown on wide screens only, where a phone camera can use it;
//  - with no store live (R445): NOTHING is drawn here. No badge, no QR, no "sign in on your phone": there is no public app to open. The sentence "coming soon to the App Store and Google Play" lives in the
//    headline/body of the screen that uses this block (create.locked_why_soon, wallet.cmp_soon_body); no date is promised.
import { appDownloadUrl, badgeFile } from "../../lib/stores";
import type { LiveStore } from "../../lib/stores";
import QrCode from "../QrCode";

type T = (key: string, params?: Record<string, string | number>) => string;

export default function GetTheApp({ stores, files, locale, home, t }: { stores: readonly LiveStore[]; files: readonly string[]; locale: string; home: string; t: T }) {
  if (stores.length === 0) return null;
  const qr = appDownloadUrl(stores, home);
  return (
    <div className="getapp" data-stores={stores.map((s) => s.id).join(",")}>
      <div className="getapp-main">
        <ul className="getapp-stores" role="list" aria-label={t("create.locked_stores_a11y")}>
          {stores.map((s) => {
            const art = badgeFile(s.id, locale, files);
            const name = t(s.id === "app-store" ? "landing.get_ios" : "landing.get_android");
            return (
              <li key={s.id}>
                {art
                  ? <a className="store-badge" href={s.url} data-store={s.id}><img src={`/badges/${art}`} alt={name} height={48} /></a>
                  : <a className="btn btn-primary" href={s.url} data-store={s.id}>{t(s.id === "app-store" ? "create.locked_store_ios" : "create.locked_store_play")}</a>}
              </li>
            );
          })}
        </ul>
        <p className="getapp-note">{t("create.locked_same_account")}</p>
      </div>
      {qr && (
        <figure className="getapp-qr">
          <QrCode text={qr} label={t("create.locked_qr_a11y")} />
          <figcaption>{t("create.locked_qr")}</figcaption>
        </figure>
      )}
    </div>
  );
}
