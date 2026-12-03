// Create for an account that cannot make a video right now (docs/PLANS.md section 3; R443 docs/WEB_FREE_LOCK_R443.md). The commonest case on production is a FREE account on the web: free videos need a real
// device, which only the phone apps can prove (reason `app_only`). The screen says so in plain words and shows the way out: the app (badge for a store that is live, QR on wide screens, or, while no store is live, the plain sentence that the app is coming soon: no badge, no QR, nothing to open), the plans page, the credits the person has and when the free ones arrive, and the showcase of videos made with VideoMK (`GET /gallery`).
// Other reasons (used up, paused, not offered) keep the server's own sentence under a headline that fits them. No dark patterns: no timer, no pressure, nothing pre-selected, every action says what it does.
import "../../styles/app-b.css";
import { useEffect, useState } from "react";
import { AIcon as Icon } from "./icons";
import { EmptyState } from "../ui";
import GetTheApp from "./GetTheApp";
import Shortcuts from "./Shortcuts";
import { getGallery } from "../../lib/plan";
import type { CreateLock, GalleryVideo } from "../../lib/plan";
import { BADGE_FILES, liveStores } from "../../lib/stores";
import type { LiveStore } from "../../lib/stores";
import { siteUrl } from "../../lib/links";
import { formatDuration } from "../../lib/videos";
import { useLocale } from "../../lib/useLocale";
import type { Locale } from "../../lib/i18n";

type T = (key: string, params?: Record<string, string | number>) => string;
/** What the screen needs of the wallet: the balance and when the next free credits arrive. */
export interface LockCredits { balance: number; next_daily_at: number | null; next_free_credits?: number }

function ShowcaseTile({ v, t }: { v: GalleryVideo; t: T }) {
  const [playing, setPlaying] = useState(false);
  const dur = formatDuration(v.seconds);
  const name = v.title || t("gen.untitled");
  return (
    <li className="show-tile" data-aspect={v.aspect ?? "16:9"}>
      <span className="show-pic" style={{ aspectRatio: (v.aspect ?? "16:9").replace(":", " / ") }}>
        {playing
          ? <video src={v.video_url} poster={v.poster_url ?? undefined} controls autoPlay playsInline aria-label={name} />
          : <button type="button" className="show-play" aria-label={t("gen.watch", { title: name })} onClick={() => setPlaying(true)}>
              {v.poster_url && <img src={v.poster_url} alt="" loading="lazy" decoding="async" />}
              <span className="show-glyph" aria-hidden="true"><Icon name="play" size={22} /></span>
              {dur && <span className="duration">{dur}</span>}
            </button>}
      </span>
      {v.title && <p className="vtile-title">{v.title}</p>}
    </li>
  );
}

/** The headline for a lock: for `app_only` "Get the VideoMK app" when a store is live, "Free videos will be made in the app" while none is (R445: never tell people to get something that does not exist);
 *  one that fits the reason for the others. */
export function lockHeadKey(reason?: string, storeLive = true): string {
  return reason === "app_only" ? (storeLive ? "create.locked_head_app" : "create.locked_head_soon") : reason === "used" || reason === "monthly_cap" ? "create.locked_head_used" : reason === "paused" ? "create.locked_head_paused" : "create.locked_head_off";
}

/** The sentence under the headline of an `app_only` lock: the plain reason when a store is live, the "coming soon" sentence while none is. */
export function lockWhyKey(storeLive: boolean): string { return storeLive ? "create.locked_why" : "create.locked_why_soon"; }

/** "You have 0 credits now. 30 free credits arrive on December 10." from the wallet's own fields (the date is the server's, written in the person's language). Empty without a wallet. */
export function creditsStatus(c: LockCredits | null | undefined, t: T, locale: string): string {
  if (!c) return "";
  const have = t("create.locked_have", { n: c.balance });
  if (!c.next_daily_at) return have;
  const date = new Intl.DateTimeFormat(locale, { day: "numeric", month: "long" }).format(new Date(c.next_daily_at * 1000));
  return `${have} ${c.next_free_credits && c.next_free_credits > 0 ? t("create.locked_refill", { n: c.next_free_credits, date }) : t("credits.next_free", { date })}`;
}

export interface LockedViewProps { lock: CreateLock; credits?: LockCredits | null; videos: GalleryVideo[]; t: T; locale?: string; stores?: readonly LiveStore[]; files?: readonly string[]; home?: string }

/** The locked screen's content, without the network (drawn on its own in the tests). */
export function LockedView({ lock, credits = null, videos, t, locale = "en", stores = [], files = [], home = "" }: LockedViewProps) {
  const appOnly = lock.reason === "app_only";
  const status = creditsStatus(credits, t, locale);
  const plansPrimary = !appOnly || stores.length === 0;   // with a store to open, the app is the one main action; otherwise the plans page is
  return (
    <>
      <div className="compose-head"><h1 className="compose-title">{t(lockHeadKey(lock.reason, stores.length > 0))}</h1></div>
      <div className="composer-card create-locked lock-card" data-reason={lock.reason ?? "unknown"}>
        <span className="locked-badge" aria-hidden="true"><Icon name={appOnly ? "phone" : "lock"} size={22} /></span>
        <p className="locked-msg">{appOnly ? t(lockWhyKey(stores.length > 0)) : lock.message || t("create.locked_fallback")}</p>
        {appOnly && <GetTheApp stores={stores} files={files} locale={locale} home={home} t={t} />}
        {status && <p className="locked-credits" role="status">{status}</p>}
        <div className="locked-actions">
          <a className={`btn ${plansPrimary ? "btn-primary" : "btn-tonal"}`} href="/wallet/plans" data-act="plans">{t("create.locked_plans")}</a>
          <a className="locked-link" href={videos.length > 0 ? "#showcase" : `${siteUrl("/", locale as Locale)}#gallery`} data-act="gallery">{t("create.locked_gallery")}</a>
        </div>
      </div>
      {videos.length > 0 && (
        <div className="showcase" id="showcase">
          <p className="eyebrow" id="showcase-title">{t("create.showcase")}</p>
          <ul className="show-grid" aria-labelledby="showcase-title">{videos.map((v) => <ShowcaseTile key={v.id} v={v} t={t} />)}</ul>
        </div>
      )}
    </>
  );
}

/** The Videos page with no videos yet, for an account that cannot create here: the same words and the same ways out as the locked Create screen, never a "Make my first video" button that leads to a lock. */
export function LockedEmpty({ lock, credits = null, t, locale = "en", stores = [], files = [], home = "" }: Omit<LockedViewProps, "videos">) {
  const appOnly = lock.reason === "app_only";
  const status = creditsStatus(credits, t, locale);
  return (
    <EmptyState
      title={t(lockHeadKey(lock.reason, stores.length > 0))}
      body={appOnly ? t(lockWhyKey(stores.length > 0)) : lock.message || t("create.locked_fallback")}
      action={(
        <div className="lock-empty" data-reason={lock.reason ?? "unknown"}>
          {appOnly && <GetTheApp stores={stores} files={files} locale={locale} home={home} t={t} />}
          {status && <p className="locked-credits" role="status">{status}</p>}
          <div className="locked-actions"><a className={`btn ${!appOnly || stores.length === 0 ? "btn-primary" : "btn-tonal"}`} href="/wallet/plans" data-act="plans">{t("create.locked_plans")}</a></div>
        </div>
      )}
    />
  );
}

export default function CreateLocked({ lock, credits }: { lock: CreateLock; credits?: LockCredits | null }) {
  const { t, locale } = useLocale();
  const [videos, setVideos] = useState<GalleryVideo[]>([]);
  useEffect(() => { let alive = true; void getGallery().then((v) => alive && setVideos(v)); return () => { alive = false; }; }, []);
  return (
    <section className="page compose is-gated">
      <div className="compose-aura" aria-hidden="true" />
      <LockedView lock={lock} credits={credits} videos={videos} t={t} locale={locale} stores={liveStores()} files={BADGE_FILES} home={siteUrl("/", locale)} />
      <Shortcuts />
    </section>
  );
}
