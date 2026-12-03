import { afterEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { readFileSync, readdirSync } from "node:fs";
import { LockedEmpty, LockedView } from "./app/CreateLocked";
import { PlansOverview, PlansView, buyState, freeLine } from "./PlansPage";
import type { ViewProps } from "./PlansPage";
import { parsePlanView } from "../lib/pay";
import { translate } from "../lib/i18n";
import { railCard } from "../lib/credits";
import { getRefunds } from "../data/legal/refunds";
import { getTerms } from "../data/legal/terms";
import { getPrivacy } from "../data/legal/privacy";
import { getDelete } from "../data/legal/delete";

// R445 (docs/WEB_FREE_LOCK_R443.md, "R445"): the web says the app is COMING SOON while no store is live, switches to "Get the app" by itself when a store flag is set, and never offers a checkout while web purchases are off.
// Every state below is rendered from the real build flags (PUBLIC_APP_STORE_URL / PUBLIC_PLAY_STORE_URL read by lib/stores.ts), in English and Spanish. Invented data only, no network.
const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const IOS = "https://apps.apple.com/app/id1";
const PLAY = "https://play.google.com/store/apps/details?id=com.videomk.app";
const HOME = "https://videomk.com/";
const ART = ["app-store-en.svg", "app-store-es.svg", "google-play-en.png", "google-play-es.png"];
const APP_ONLY = { message: "server text", reason: "app_only" };
const FREE = { balance: 0, next_daily_at: Date.UTC(2026, 11, 10, 12) / 1000, next_free_credits: 30 };
const SOON_EN = "The VideoMK app is coming soon to the App Store and Google Play. Free videos and paid plans will be available there.";
const SOON_ES = "La app de VideoMK llegará pronto a la App Store y a Google Play. Los videos gratis y los planes de pago estarán disponibles allí.";

const mkPlans = () => [
  { id: "free", name: "Free", limits: { credits_per_month: 0, max_seconds: 60, resolutions: ["720p", "1080p"] } },
  { id: "pro", name: "Pro", limits: { credits_per_month: 300, max_seconds: 300, resolutions: ["720p", "1080p"] }, price_usd: { monthly: 20, yearly: 200 }, products: { web: { monthly: "pro_monthly", yearly: "pro_yearly" } } },
  { id: "max", name: "Max", limits: { credits_per_month: 2000, max_seconds: 720, resolutions: ["720p", "1080p", "2160p"] }, price_usd: { monthly: 100, yearly: 1000 }, products: { web: { monthly: "max_monthly", yearly: "max_yearly" } } },
];
const planView = (purchases: object) => parsePlanView({ purchases, plan: { id: "free", name: "Free", state: "active" }, plans: mkPlans() });
const OFF = { web: false, apple: false, google: false };

/** The stores exactly as the build sets them: the env flags go through lib/stores.ts, a fresh module each time. */
async function build(ios: string, android: string) {
  vi.resetModules(); vi.stubEnv("PUBLIC_APP_STORE_URL", ios); vi.stubEnv("PUBLIC_PLAY_STORE_URL", android);
  return await import("../lib/stores");
}
afterEach(() => { vi.unstubAllEnvs(); });

const lock = (stores: ReturnType<typeof import("../lib/stores").liveStores>, t = en, locale = "en") => html(<LockedView lock={APP_ONLY} credits={FREE} videos={[]} t={t} locale={locale} stores={stores} files={ART} home={HOME} />);
const empty = (stores: ReturnType<typeof import("../lib/stores").liveStores>, t = en, locale = "en") => html(<LockedEmpty lock={APP_ONLY} credits={FREE} t={t} locale={locale} stores={stores} files={ART} home={HOME} />);
const plans = (stores: ReturnType<typeof import("../lib/stores").liveStores>, purchases: object = OFF, t = en, locale = "en") => html(<PlansOverview t={t} locale={locale} view={planView(purchases)} free={freeLine(30)} stores={stores} files={ART} home={HOME} />);

describe("state 1, no store (production today): the app is coming soon", () => {
  it("Create, English: the sentence, the credits status, See plans; nothing to download", async () => {
    const { liveStores } = await build("", "");
    expect(liveStores()).toEqual([]);
    const m = lock(liveStores());
    expect(m).toContain(SOON_EN); expect(m).toContain("Free videos will be made in the app");
    expect(m).toContain("You have 0 credits now. You get 30 free credits on December 10.");
    expect(m).toMatch(/<a class="btn btn-primary" href="\/wallet\/plans" data-act="plans">See plans<\/a>/);
    expect(m).not.toMatch(/data-store=|<img|data-qr|Get the app|Get the VideoMK app|sign in with the same account|on your phone|TestFlight/i);
  });
  it("Create, Spanish", async () => {
    const { liveStores } = await build("", "");
    const m = lock(liveStores(), es, "es");
    expect(m).toContain(SOON_ES); expect(m).toContain("Los videos gratis se harán en la app");
    expect(m).toContain("Ahora tienes 0 créditos. Recibes 30 créditos gratis el 10 de diciembre."); expect(m).toContain(">Ver planes<");
    expect(m).not.toMatch(/data-store=|<img|data-qr|Consigue la app|en tu teléfono/);
  });
  it("Videos empty state says the same and keeps no 'Make my first video'", async () => {
    const { liveStores } = await build("", "");
    const m = empty(liveStores());
    expect(m).toContain(SOON_EN); expect(m).toContain("Free videos will be made in the app"); expect(m).not.toMatch(/data-store=|on your phone|href="\/new"|Make my first video/);
    expect(empty(liveStores(), es, "es")).toContain(SOON_ES);
  });
  it("the plans page: honest 'Plans will be available in the app when it launches', cards with the server's numbers, no store badge", async () => {
    const { liveStores } = await build("", "");
    const m = plans(liveStores());
    expect(m).toContain("Plans will be available in the app when it launches"); expect(m).toContain(SOON_EN); expect(m).toContain("Nothing is on sale yet, so nothing can be charged.");
    expect(m).toContain('data-state="soon"'); expect(m).toContain('data-stores="none"');
    expect(m).toContain("$20.00 a month"); expect(m).toContain("$100.00 a month"); expect(m).toContain("300 credits a month"); expect(m).toContain("2000 credits a month");
    expect(m).toContain("Free videos will be made in the VideoMK app, coming soon."); expect((m.match(/In the app, when it launches/g) ?? []).length).toBe(2);
    expect(m).not.toMatch(/on the web|available on the web|opening soon|data-store=|<img|data-qr/i);   // "Plans will be available in the app", never "on the web"
  });
  it("the plans page, Spanish", async () => {
    const { liveStores } = await build("", "");
    const m = plans(liveStores(), OFF, es, "es");
    expect(m).toContain("Los planes estarán disponibles en la app cuando se lance"); expect(m).toContain(SOON_ES); expect(m).toContain("En la app, cuando se lance");
    expect(m).not.toMatch(/en la web|Próximamente|data-store=/);
  });
  it("the sidebar credit chip and the credits page promise nothing about an app", () => {
    const card = railCard({ unlimited: false, balance: 0, next_daily_at: FREE.next_daily_at, next_free_credits: 30, plans: { plan: { id: "free" } } as never }, en, "en");
    expect({ ...card, sub: card.sub.replace(/\s/g, " ") }).toEqual({ n: "0 credits", sub: "30 free on Dec 10 · See plans", href: "/wallet/plans" });
    expect(`${card.n} ${card.sub}`).not.toMatch(/app|phone|store/i);
    const wallet = readFileSync(new URL("./WalletPage.tsx", import.meta.url), "utf8");
    expect(wallet).toContain('href="/wallet/plans">{t("credits.see_plans")}</a>'); expect(wallet).not.toMatch(/disabled=|coming_soon|credits\.soon/);
  });
});

describe("state 2, one store live: 'Get the app' by itself, only that store", () => {
  it("App Store only: the badge, a QR to the store page, the plain reason, no 'coming soon'", async () => {
    const { liveStores } = await build(IOS, "");
    const m = lock(liveStores());
    expect(m).toContain("Get the VideoMK app"); expect(m).toContain("To keep free videos fair for everyone, free accounts create in the app.");
    expect(m).toContain('data-store="app-store"'); expect(m).not.toContain('data-store="google-play"'); expect(m).toContain(`data-qr="${IOS}"`); expect(m).toContain('src="/badges/app-store-en.svg"');
    expect(m).not.toMatch(/coming soon|will be made in the app/);
    expect(m).toMatch(/<a class="btn btn-tonal" href="\/wallet\/plans"/);   // the app is the main action; See plans stays
  });
  it("Google Play only", async () => {
    const { liveStores } = await build("", PLAY);
    const m = lock(liveStores());
    expect(m).toContain('data-store="google-play"'); expect(m).not.toContain('data-store="app-store"'); expect(m).toContain(`data-qr="${PLAY}"`); expect(m).toContain("Get the VideoMK app"); expect(m).not.toContain("coming soon");
  });
  it("a value that is not a store page is ignored: the screen stays on 'coming soon'", async () => {
    const { liveStores } = await build("https://example.com/app", "http://play.google.com/x");
    expect(liveStores()).toEqual([]); expect(lock(liveStores())).toContain(SOON_EN);
  });
  it("the plans page shows the store and says plans will open in the app (nothing on sale yet)", async () => {
    const { liveStores } = await build(IOS, "");
    const m = plans(liveStores());
    expect(m).toContain("Plans will open in the app"); expect(m).toContain("Get the VideoMK app to make your free videos."); expect(m).toContain('data-stores="live"');
    expect(m).toContain('data-store="app-store"'); expect(m).not.toContain("coming soon"); expect(m).toContain("Free videos are made in the VideoMK app."); expect(m).not.toContain("will be made in the VideoMK app"); expect(m).toContain("In the VideoMK app"); expect(m).not.toContain("when it launches");
  });
});

describe("state 3, both stores live", () => {
  it("both badges, App Store first, QR to the site's home, Get the app", async () => {
    const { liveStores } = await build(IOS, PLAY);
    const m = lock(liveStores());
    expect(m.indexOf('data-store="app-store"')).toBeGreaterThan(0); expect(m.indexOf('data-store="app-store"')).toBeLessThan(m.indexOf('data-store="google-play"'));
    expect(m).toContain(`data-qr="${HOME}"`); expect(m).toContain("Get the VideoMK app"); expect(m).toContain("Then sign in with the same account."); expect(m).not.toContain("coming soon");
    const v = empty(liveStores()); expect(v).toContain('data-store="app-store"'); expect(v).toContain('data-store="google-play"'); expect(v).not.toContain("coming soon");
    const p = plans(liveStores()); expect(p).toContain('data-store="app-store"'); expect(p).toContain('data-store="google-play"'); expect(p).toContain("Plans will open in the app");
  });
  it("the apps selling (server purchases.apple / google true): 'bought in the app, not on the web', badges shown", async () => {
    const { liveStores } = await build(IOS, PLAY);
    const m = plans(liveStores(), { web: false, apple: true, google: true });
    expect(m).toContain("Paid plans are bought in the VideoMK app, not on the web."); expect(m).toContain("In the VideoMK app"); expect(m).toContain('data-store="google-play"'); expect(m).not.toContain("coming soon");
  });
});

describe("state 4, Spanish with stores live", () => {
  it("Create, Videos and Plans switch to 'Consigue la app' with the Spanish artwork", async () => {
    const { liveStores } = await build(IOS, PLAY);
    const m = lock(liveStores(), es, "es");
    expect(m).toContain("Consigue la app de VideoMK"); expect(m).toContain("las cuentas gratis crean en la app."); expect(m).toContain('src="/badges/app-store-es.svg"'); expect(m).toContain("Escanea con la cámara de tu teléfono"); expect(m).not.toContain("llegará pronto");
    expect(empty(liveStores(), es, "es")).toContain("Consigue la app de VideoMK");
    const p = plans(liveStores(), OFF, es, "es"); expect(p).toContain("Los planes abrirán en la app"); expect(p).toContain("Consigue la app de VideoMK para hacer tus videos gratis."); expect(p).toContain('src="/badges/google-play-es.png"');
  });
});

describe("the screens read the build flags themselves (nobody has to edit copy when a store goes live)", () => {
  it("CreateLocked, the Videos page and the plans page all take liveStores() and BADGE_FILES from lib/stores", () => {
    const cl = readFileSync(new URL("./app/CreateLocked.tsx", import.meta.url), "utf8");
    expect(cl).toContain("stores={liveStores()} files={BADGE_FILES}");
    const vp = readFileSync(new URL("./app/VideosPage.tsx", import.meta.url), "utf8");
    expect(vp).toMatch(/LockedEmpty[^\n]*stores=\{liveStores\(\)\}|stores=\{liveStores\(\)\}[^\n]*LockedEmpty/s);
    const pp = readFileSync(new URL("./PlansPage.tsx", import.meta.url), "utf8");
    expect(pp).toContain("stores={liveStores()} files={BADGE_FILES}");
  });
  it("the official artwork is picked up from public/badges at build time (astro.config.mjs lists the folder), and a store without artwork gets a text button", () => {
    expect(readFileSync(new URL("../../astro.config.mjs", import.meta.url), "utf8")).toContain("__BADGE_FILES__");
    expect(lock([{ id: "app-store", url: IOS }]).replace(/files/g, "")).toContain('src="/badges/app-store-en.svg"');
    const noArt = html(<LockedView lock={APP_ONLY} credits={FREE} videos={[]} t={en} locale="en" stores={[{ id: "app-store", url: IOS }]} files={[]} home={HOME} />);
    expect(noArt).toContain(">Open the App Store<"); expect(noArt).not.toContain("<img");
  });
});

describe("nothing on the web offers a checkout while purchases_web_on is off", () => {
  const props = (view: ReturnType<typeof planView>): ViewProps => ({ t: en, locale: "en", view, options: null, yearly: false, selected: "pro", ticked: [false, false], busy: "", error: null, confirming: false, withdrawn: null,
    onYearly() {}, onSelect() {}, onTick() {}, onCheckout() {}, onPortal() {}, onWithdrawAsk() {}, onWithdrawYes() {}, onWithdrawNo() {} });
  it("the server's web switch off (or the pay address missing) means webOn false and no web option, whatever else is sent", () => {
    for (const purchases of [OFF, { web: false, apple: true, google: true }, { web: true }, { web: true, api_base: "" }]) {
      const v = planView(purchases);
      expect(v.webOn, JSON.stringify(purchases)).toBe(false); expect(v.options).toEqual([]); expect(v.apiBase).toBeNull(); expect(buyState(v)).not.toBe("web");
    }
  });
  it("the plans page in every off state has no button, no input, no form, no checkout words and no link to a payment page", async () => {
    for (const [ios, play] of [["", ""], [IOS, ""], [IOS, PLAY]]) {
      const { liveStores } = await build(ios, play);
      for (const purchases of [OFF, { web: false, apple: true, google: true }, { web: true }]) for (const [t, l] of [[en, "en"], [es, "es"]] as const) {
        const m = plans(liveStores(), purchases, t, l);
        expect(m, `${ios}|${play}|${JSON.stringify(purchases)}|${l}`).not.toMatch(/<form|<input|<button|checkout|stripe|Continue to payment|Continuar al pago|Subscribe|Suscribirte|Buy now|Comprar/i);
        expect(m).not.toContain("You can subscribe here on the web");
        expect((m.match(/href="[^"]*"/g) ?? []).filter((h) => !/href="(\/wallet|\/badges\/|https:\/\/(apps\.apple\.com|play\.google\.com)\/|https:\/\/videomk\.com\/)/.test(h))).toEqual([]);
      }
    }
  });
  it("PlansView (the checkout) with the switch off renders no plan to pick and no pay button", () => {
    const m = html(<PlansView {...props(planView(OFF))} />);
    expect(m).not.toMatch(/Continue to payment|type="radio"|type="checkbox"|You can subscribe here/);
  });
  it("the only code that starts a checkout is behind the web switch, and nothing else imports it", () => {
    const pp = readFileSync(new URL("./PlansPage.tsx", import.meta.url), "utf8");
    expect(pp).toContain("if (view2 && !view2.webOn && view2.catalog.length > 0) return <PlansOverview");
    expect(pp).toContain("if (!view2 || !view2.webOn || !view2.apiBase) {");   // the fallback page for the switch off: a sentence and a link, no checkout
    const root = new URL("../", import.meta.url).pathname;
    const files: string[] = [];
    const walk = (d: string) => { for (const e of readdirSync(d, { withFileTypes: true })) { const p = `${d}/${e.name}`; if (e.isDirectory()) walk(p); else if (/\.(tsx?|astro)$/.test(e.name) && !/\.test\./.test(e.name)) files.push(p); } };
    walk(root);
    const users = files.filter((f) => /startCheckout|openPortal|checkout\.stripe|stripe\.com/.test(readFileSync(f, "utf8"))).map((f) => f.replace(root, ""));
    expect(users.sort()).toEqual(["/components/PlansPage.tsx", "/lib/pay.ts"]);
  });
  it("the fallback sentence (plans could not be shown) says plans are not sold on the web, and they will be in the app", () => {
    expect(en("wallet.pay_off")).toBe("Plans are not sold on the web. They will be available in the VideoMK app.");
    expect(es("wallet.pay_off")).toBe("Los planes no se venden en la web. Estarán disponibles en la app de VideoMK.");
  });
});

describe("the site's words, legal included, say 'no purchases yet' and never send people to an app that is not public", () => {
  const text = (o: unknown): string => JSON.stringify(o);
  it("Terms, Privacy, Refunds and the delete page: 'not on sale yet' in both languages", () => {
    expect(text(getRefunds("en"))).toContain("Plans and credit packs are not on sale yet."); expect(text(getRefunds("es"))).toContain("todavía no están a la venta");
    expect(text(getTerms("en"))).toContain("They are not on sale yet."); expect(text(getTerms("en"))).toContain("Buying is not available yet."); expect(text(getTerms("es"))).toContain("Todavía no están a la venta");
    expect(text(getPrivacy("en"))).toContain("Nothing is on sale yet, so today we hold no purchase data."); expect(text(getPrivacy("es"))).toContain("todavía no se usa: no hay nada a la venta");
    expect(text(getDelete("en"))).toContain("Paid plans are not on sale yet."); expect(text(getDelete("es"))).toContain("todavía no están a la venta");
  });
  it("no legal page says a purchase can be made today, on the web or in an app", () => {
    for (const l of ["en", "es"] as const) for (const doc of [getRefunds(l), getTerms(l), getPrivacy(l), getDelete(l)]) {
      expect(text(doc)).not.toMatch(/you can (now )?buy (a plan|credits) (today|now|here)|ya puedes comprar|buy it now|available to buy now/i);
    }
  });
  it("no catalogue line in either language tells people to open or sign in on a phone app, and the old key is gone", () => {
    const dir = new URL("../i18n/", import.meta.url).pathname;
    for (const f of readdirSync(dir).filter((n) => /\.(en|es)\.json$/.test(n))) {
      const j = JSON.parse(readFileSync(dir + f, "utf8")) as Record<string, string>;
      expect(j["create.locked_open_phone"], f).toBeUndefined();
      for (const [k, v] of Object.entries(j)) expect(v, `${f} ${k}`).not.toMatch(/Open VideoMK on your phone|Abre VideoMK en tu teléfono|Paid plans are coming soon|Los planes de pago llegan pronto/);
    }
  });
  it("the marketing page names the apps only when a store link exists", () => {
    const landing = readFileSync(new URL("./Landing.astro", import.meta.url), "utf8");
    expect(landing).toContain('["devices", HAS_STORE ? "apps" : "web"]'); expect(landing).toContain("{HAS_STORE && (");
    expect(readFileSync(new URL("./StoreBadges.astro", import.meta.url), "utf8")).toContain(".filter((s) => s.url)");
  });
});
