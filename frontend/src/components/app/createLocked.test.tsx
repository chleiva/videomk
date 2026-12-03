import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { readFileSync } from "node:fs";
import { LockedEmpty, LockedView, creditsStatus, lockHeadKey } from "./CreateLocked";
import { createLock, parsePlanState } from "../../lib/plan";
import { appDownloadUrl, badgeFile, liveStores } from "../../lib/stores";
import { translate } from "../../lib/i18n";

// R443: the screen a FREE account meets on the web (production: free videos are made in the apps, reason `app_only`). Every state, in both languages. Invented data only.
const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const count = (s: string, re: RegExp) => (s.match(re) ?? []).length;
const at = Date.UTC(2026, 11, 10, 12) / 1000;   // 10 December, noon UTC: the same calendar day in every time zone that matters
const APP_ONLY = { message: "Free videos are made in the VideoMK app. Here you can watch the gallery or choose a plan.", reason: "app_only" };
const FREE_NOW = { balance: 0, next_daily_at: at, next_free_credits: 30 };
const IOS = "https://apps.apple.com/app/id1";
const PLAY = "https://play.google.com/store/apps/details?id=com.videomk.app";
const HOME = "https://videomk.com/";
const ART = ["app-store-en.svg", "app-store-es.svg", "google-play-en.png", "google-play-es.png"];
const videos = [{ id: "forest", title: "How a forest breathes", video_url: "https://cdn/x.mp4", poster_url: "https://cdn/x.jpg", aspect: "16:9", seconds: 28 }, { id: "short", title: "Three focus tips", video_url: "https://cdn/y.mp4", poster_url: null, aspect: "9:16", seconds: 15 }];
const view = (o: Partial<Parameters<typeof LockedView>[0]> = {}) => html(<LockedView lock={APP_ONLY} credits={FREE_NOW} videos={[]} t={en} locale="en" stores={[]} files={[]} home={HOME} {...o} />);

describe("free account on the web, no store live yet (today on production)", () => {
  const m = view();
  it("R445: the app is coming soon, said plainly; nothing to download, nothing to open, no date", () => {
    expect(m).toContain("Free videos will be made in the app");
    expect(m).toContain("The VideoMK app is coming soon to the App Store and Google Play. Free videos and paid plans will be available there.");
    expect(m).not.toMatch(/data-store=|<img|<svg class="qr"|class="getapp"|href="https?:\/\/(apps\.apple|play\.google)|TestFlight|early access/);   // no badge, no QR, no link to a page that does not exist
    expect(m).not.toMatch(/sign in with the same account|on your phone|Get the app|Get the VideoMK app|Open the App Store|Download on/i);   // nothing tells people to go and get an app that is not public
    expect(m).not.toMatch(/\b(January|February|March|April|May|June|July|August|September|October|November) \d|Q[1-4] 20|in 20\d\d|next week|next month/);   // no launch date promised (the only date is the free credits on 10 December)
    expect(m).not.toContain("Paid plans are coming soon");                                          // the old sentence is gone
    expect(m).not.toContain("Your free videos are made in the app");                                // the R443 sentence is gone
  });
  it("the credits in plain words, the date from the server, localised", () => {
    expect(m).toContain("You have 0 credits now. You get 30 free credits on December 10.");
  });
  it("See plans opens the plans page; the gallery link is there; See plans is the one primary action", () => {
    expect(m).toMatch(/<a class="btn btn-primary" href="\/wallet\/plans" data-act="plans">See plans<\/a>/);
    expect(m).toContain('data-act="gallery"'); expect(m).toContain("Watch videos made with VideoMK");
    expect(m).toContain("https://videomk.com/#gallery");   // no showcase loaded: the site's gallery
  });
  it("no form, no buy button, no dark pattern (no timer, no countdown, nothing pre-selected)", () => {
    expect(m).not.toMatch(/<form|<textarea|<input|countdown|hurry|only \d|limited time|last chance/i);
  });
});

describe("free account on the web, with stores live", () => {
  const both = liveStores(IOS, PLAY);
  it("the App Store badge first, then Google Play, official artwork, localised alt text, and a QR code to the site's home", () => {
    const m = view({ stores: both, files: ART });
    expect(m.indexOf('data-store="app-store"')).toBeGreaterThan(0); expect(m.indexOf('data-store="app-store"')).toBeLessThan(m.indexOf('data-store="google-play"'));
    expect(m).toContain('src="/badges/app-store-en.svg"'); expect(m).toContain('src="/badges/google-play-en.png"');
    expect(m).toContain('alt="Download on the App Store"'); expect(m).toContain('alt="Get it on Google Play"');
    expect(m).toContain(`href="${IOS}"`); expect(m).toContain(`href="${PLAY}"`);
    expect(m).toContain(`data-qr="${HOME}"`); expect(m).toContain("Scan with your phone’s camera"); expect(m).toContain('role="img"');
    expect(m).toContain("Then sign in with the same account."); expect(m).not.toContain("Open VideoMK on your phone"); expect(m).not.toContain("coming soon");
    expect(m).toContain("Get the VideoMK app"); expect(m).toContain("To keep free videos fair for everyone, free accounts create in the app.");
    expect(m).toMatch(/<a class="btn btn-tonal" href="\/wallet\/plans"/);   // the app is the main action now
  });
  it("only the store that is live: one badge, and the QR opens that store's page", () => {
    const ios = view({ stores: liveStores(IOS, ""), files: ART }), play = view({ stores: liveStores("", PLAY), files: ART });
    expect(ios).toContain('data-store="app-store"'); expect(ios).not.toContain('data-store="google-play"'); expect(ios).toContain(`data-qr="${IOS}"`);
    expect(play).toContain('data-store="google-play"'); expect(play).not.toContain('data-store="app-store"'); expect(play).toContain(`data-qr="${PLAY}"`);
  });
  it("a live store without its official artwork gets a plain text button, never a home-made badge", () => {
    const m = view({ stores: both, files: [] });
    expect(m).not.toContain("<img"); expect(m).toContain(">Open the App Store<"); expect(m).toContain(">Open Google Play<");
  });
  it("Spanish: artwork and words of the language", () => {
    const m = view({ stores: both, files: ART, t: es, locale: "es" });
    expect(m).toContain('src="/badges/app-store-es.svg"'); expect(m).toContain('src="/badges/google-play-es.png"'); expect(m).toContain('alt="Descárgalo en el App Store"');
    expect(m).toContain("Escanea con la cámara de tu teléfono");
  });
});

describe("the credits line", () => {
  it("pending refill: how many and when; no refill date: only what the person has", () => {
    expect(creditsStatus(FREE_NOW, en, "en")).toBe("You have 0 credits now. You get 30 free credits on December 10.");
    expect(creditsStatus({ balance: 1, next_daily_at: at, next_free_credits: 1 }, en, "en")).toBe("You have 1 credit now. You get 1 free credit on December 10.");
    expect(creditsStatus({ balance: 0, next_daily_at: at }, en, "en")).toBe("You have 0 credits now. Next free credit: December 10");
    expect(creditsStatus({ balance: 0, next_daily_at: null }, en, "en")).toBe("You have 0 credits now.");
    expect(creditsStatus(null, en, "en")).toBe("");
  });
  it("Spanish dates and plurals", () => {
    expect(creditsStatus(FREE_NOW, es, "es")).toBe("Ahora tienes 0 créditos. Recibes 30 créditos gratis el 10 de diciembre.");
    expect(creditsStatus({ balance: 1, next_daily_at: null }, es, "es")).toBe("Ahora tienes 1 crédito.");
  });
  it("the screen shows no credits line when the wallet could not be read", () => {
    expect(view({ credits: null })).not.toContain("You have");
  });
});

describe("a free account that is locked for another reason keeps the server's sentence", () => {
  it.each([["used", "create.locked_head_used"], ["monthly_cap", "create.locked_head_used"], ["paused", "create.locked_head_paused"], ["off", "create.locked_head_off"], ["not_available", "create.locked_head_off"], [undefined, "create.locked_head_off"]])("%s", (reason, key) => {
    expect(lockHeadKey(reason)).toBe(key);
    const m = view({ lock: { reason, message: "Back tomorrow." }, stores: liveStores(IOS, PLAY), files: ART });
    expect(m).toContain("Back tomorrow."); expect(m).toContain(en(key)); expect(m).not.toContain("made in the app"); expect(m).not.toContain("data-store="); expect(m).toContain('href="/wallet/plans"');
  });
  it("without a message or a showcase it still says something true, in Spanish too", () => {
    const m = view({ lock: {}, t: es, locale: "es", credits: null });
    expect(m).toContain("Crear videos no está disponible en esta cuenta por ahora."); expect(m).not.toContain("showcase");
  });
});

describe("the showcase", () => {
  it("the gallery link jumps to it when it is there", () => {
    const m = view({ videos });
    expect(m).toContain('id="showcase"'); expect(m).toContain('href="#showcase"'); expect(m).toContain("Made with VideoMK"); expect(count(m, /class="show-tile"/g)).toBe(2);
    expect(m).toContain('aria-label="Watch How a forest breathes"'); expect(m).toContain("0:28");
  });
});

describe("a paid account, an unlimited account or an account with credits it can spend is never locked", () => {
  const free = parsePlanState({ plan: { id: "free" }, free: { available: false, reason: "app_only", credits_left: 0 } });
  it("paid / unlimited / credits of another kind: no lock; free credits that cannot be spent on the web: lock", () => {
    expect(createLock({ balance: 0, unlimited: false, plans: parsePlanState({ plan: { id: "pro" }, free: { available: false, reason: "app_only" } }) }, undefined)).toBeNull();
    expect(createLock({ balance: 0, unlimited: true, plans: free }, undefined)).toBeNull();
    expect(createLock({ balance: 5, unlimited: false, plans: free }, undefined)).toBeNull();   // credits_left 0: all 5 are of another kind
    const withFree = parsePlanState({ plan: { id: "free" }, free: { available: false, reason: "app_only", credits_left: 30 } });
    expect(createLock({ balance: 30, unlimited: false, plans: withFree }, undefined)).toMatchObject({ reason: "app_only" });   // the 30 welcome credits cannot be spent here: the form would only be refused
    expect(createLock({ balance: 35, unlimited: false, plans: withFree }, undefined)).toBeNull();                               // 5 are not free credits
    const noCount = parsePlanState({ plan: { id: "free" }, free: { available: false, reason: "app_only" } });
    expect(createLock({ balance: 3, unlimited: false, plans: noCount }, undefined)).toBeNull();                                  // an older server that sends no count keeps the old rule
  });
});

describe("the Videos page with no videos, for a locked account", () => {
  const m = html(<LockedEmpty lock={APP_ONLY} credits={FREE_NOW} t={en} locale="en" stores={liveStores(IOS, "")} files={ART} home={HOME} />);
  it("the same guidance instead of a Make my first video button that leads to a lock", () => {
    expect(m).toContain("Get the VideoMK app"); expect(m).toContain("free accounts create in the app"); expect(m).toContain('data-store="app-store"');
    expect(m).toContain("You have 0 credits now."); expect(m).toContain('href="/wallet/plans"');
    expect(m).not.toContain('href="/new"'); expect(m).not.toContain("Make my first video");
  });
  it("with no store live it says the app is coming soon, and offers no badge or QR", () => {
    const n = html(<LockedEmpty lock={APP_ONLY} credits={FREE_NOW} t={en} />);
    expect(n).toContain("Free videos will be made in the app"); expect(n).toContain("The VideoMK app is coming soon to the App Store and Google Play. Free videos and paid plans will be available there.");
    expect(n).not.toMatch(/data-store=|<img|on your phone|sign in with the same account/); expect(n).toContain('href="/wallet/plans"'); expect(n).not.toContain('href="/new"');
  });
  it("the page keeps the button for accounts that can create, and shows none while the wallet is being read", () => {
    const src = readFileSync(new URL("./VideosPage.tsx", import.meta.url), "utf8");
    expect(src).toContain('gate.state === "open" ? <a href="/new" className="btn btn-primary">{t("gen.empty_cta")}</a> : undefined');
    expect(src).toContain('gate.state === "locked" && gate.lock');
  });
});

describe("every way into Create ends on this screen, never a silent lock", () => {
  it("all the links go to /new, and /new draws CreateLocked whenever createLock says so", () => {
    const composer = readFileSync(new URL("./Composer.tsx", import.meta.url), "utf8");
    expect(composer).toContain("if (gate) return <CreateLocked lock={gate} credits={wallet} />;");
    const entries = { "VideosPage.tsx": 'href="/new"', "../WalletPage.tsx": 'href="/new"', "../WatchPage.tsx": 'const newHref = "/new"', "../Editor.tsx": 'newVideoHref="/new"', "MediaPage.tsx": 'location.assign("/new")', "../../layouts/AppLayout.astro": 'href="/new" class="app-fab"' };
    for (const [f, needle] of Object.entries(entries)) expect(readFileSync(new URL(f, import.meta.url), "utf8"), f).toContain(needle);
  });
});

describe("stores: only those that exist", () => {
  it("none set (production today): no store, no QR address", () => {
    expect(liveStores("", "")).toEqual([]); expect(appDownloadUrl([], HOME)).toBeNull();
  });
  it("one or both: App Store first; the QR goes to the store page, or to the site's home when both are live", () => {
    expect(liveStores(IOS, PLAY).map((s) => s.id)).toEqual(["app-store", "google-play"]);
    expect(appDownloadUrl(liveStores(IOS, ""), HOME)).toBe(IOS); expect(appDownloadUrl(liveStores("", PLAY), HOME)).toBe(PLAY); expect(appDownloadUrl(liveStores(IOS, PLAY), HOME)).toBe(HOME);
  });
  it("the badge artwork is used only when the file exists, in the person's language", () => {
    expect(badgeFile("app-store", "es", ART)).toBe("app-store-es.svg"); expect(badgeFile("google-play", "en", ART)).toBe("google-play-en.png");
    expect(badgeFile("app-store", "en", [])).toBeNull(); expect(badgeFile("google-play", "es", ["google-play-en.png"])).toBeNull();
  });
});

describe("words: both languages, no empty line, 14 px or more", () => {
  it("every new line exists in English and in Spanish", () => {
    for (const k of ["create.locked_head_app", "create.locked_head_soon", "create.locked_why_soon", "create.locked_head_used", "create.locked_head_paused", "create.locked_head_off", "create.locked_why", "create.locked_get", "create.locked_stores_a11y", "create.locked_store_ios", "create.locked_store_play", "create.locked_qr", "create.locked_qr_a11y",
      "create.locked_same_account", "create.locked_plans", "create.locked_gallery"]) { expect(en(k), k).not.toBe(k); expect(es(k), k).not.toBe(k); expect(es(k), k).not.toBe(en(k)); }
  });
  it("the new styles never go below 14 px (0.875rem) and use only tokens for colour", () => {
    const css = readFileSync(new URL("../../styles/app-b.css", import.meta.url), "utf8").split("\n").filter((l) => /getapp|store-badge|locked-|lock-/.test(l)).join("\n");
    expect(css).not.toMatch(/font-size:\s*(?:\d|1[0-3])(?:\.\d+)?px|font-size:\s*0?\.[0-7]\d*r?em/); expect(css).not.toMatch(/#[0-9a-fA-F]{3,6}\b/);
  });
});
