import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import facts from "../data/plan-facts.json";
import en from "../i18n/marketing.en.json";
import es from "../i18n/marketing.es.json";
import shellEn from "../i18n/common.en.json";
import shellEs from "../i18n/common.es.json";
import playerEn from "../i18n/app-player.en.json";
import libEn from "../i18n/app-library.en.json";
import { translate } from "./i18n";
import { freeOffer, marketingParams } from "./planFacts";
import { multiplier4k, nextFreeLine } from "./credits";

// The credits-truth test (R309, audit H01, P01, P05): the public pages and the app may only say what the server gives.
// It reads the SERVER's own files, so a change of the plans without a new plan-facts.json fails here.
const BACKEND = join(__dirname, "../../../backend/lambdas");
const plansPy = readFileSync(join(BACKEND, "common/plans.py"), "utf8");
const formatPy = readFileSync(join(BACKEND, "engine/format_options.py"), "utf8");
const knob = (name: string): string => {
  const m = new RegExp(`"${name}":\\s*\\(([^,]+),`).exec(plansPy);
  if (!m) throw new Error("knob not found in plans.py: " + name);
  return m[1].trim();
};
// The public site states what PRODUCTION runs: gen_plan_facts.py PROD_KNOBS override the code defaults (welcome, weekly, ledger scale)
const prodKnobs: Record<string, number> = JSON.parse(JSON.stringify(
  Object.fromEntries([...readFileSync(join(__dirname, "../../../backend/scripts/gen_plan_facts.py"), "utf8").matchAll(/PROD_KNOBS = \{([^}]*)\}/g)][0][1].split(",").map((kv) => kv.split(":").map((x) => x.trim().replace(/"/g, ""))).map(([k, v]) => [k, Number(v)])),
));
const scale = prodKnobs.credit_scale ?? 1;
const planField = (plan: string, field: string): string => {
  const row = new RegExp(`"${plan}":\\s*\\{"id":\\s*"${plan}"[\\s\\S]*?\\},\\s*(?:#.*)?\\n`).exec(plansPy);
  if (!row) throw new Error("plan not found in plans.py: " + plan);
  const m = new RegExp(`"${field}":\\s*([^,}]+)`).exec(row[0]);
  if (!m) throw new Error(`${plan}.${field} not found`);
  return m[1].trim();
};

describe("plan-facts.json is what the server enforces (backend/lambdas/common/plans.py)", () => {
  it("free allowance: welcome credits, their validity and the recurring credit", () => {
    expect(String(facts.free.welcome_credits)).toBe(String(prodKnobs.welcome_credits ?? knob("welcome_credits")));
    expect(String(facts.free.welcome_valid_days)).toBe(knob("welcome_valid_days"));
    const weekly = knob("weekly_allowance") === "True";
    expect(facts.free.cadence).toBe(weekly ? "weekly" : "daily");
    expect(String(facts.free.recurring_credits)).toBe(String(prodKnobs[weekly ? "free_weekly_credits" : "free_daily_credits"] ?? knob(weekly ? "free_weekly_credits" : "free_daily_credits")));
  });
  it("the 4K multiplier and the plan ladder", () => {
    expect(String(facts.multiplier_4k)).toBe(/^MULTIPLIER_4K\s*=\s*(\d+)/m.exec(formatPy)![1]);
    for (const p of ["free", "pro", "max"] as const) {
      expect(String(facts.plans[p].max_seconds), `${p} max_seconds`).toBe(planField(p, "max_seconds"));
      expect(facts.plans[p].credits_per_month, `${p} credits`).toBe(Number(planField(p, "credits_per_month")) * scale);
      expect(facts.plans[p].watermark_forced ? "True" : "False").toBe(planField(p, "watermark_forced"));
    }
    expect(facts.plans.max.max_resolution).toBe("2160p");
    expect(String(facts.plans.free.attachments_per_video)).toBe(knob("photos_per_video_free"));
    expect(facts.plans.max.attachments_per_video).toBe(Number(/^MAX_PHOTOS\s*=\s*(\d+)/m.exec(readFileSync(join(BACKEND, "common/photo_ids.py"), "utf8"))![1]));
    expect(facts.max_minutes).toBe(facts.plans.max.max_seconds / 60);
  });
});

describe("the marketing copy never types a number of its own", () => {
  // what a string may contain besides placeholders: the unit ("1 credit", "1 min"), names of formats and resolutions
  const ALLOWED = [/\{[^{}]*(\{[^{}]*\}[^{}]*)*\}/g, /\b4K\b/g, /\b1080p\b/g, /\b\d+:\d+\b/g, /\b1 (credit|crédito)\b/g];
  const SKIP = /^(legal\.|gallery\.seconds$)/;
  for (const [name, cat] of [["en", en], ["es", es]] as const) {
    it(`${name}: no digits outside placeholders`, () => {
      for (const [k, v] of Object.entries(cat as Record<string, string>)) {
        if (SKIP.test(k)) continue;
        const rest = ALLOWED.reduce((s, re) => s.replace(re, ""), v);
        expect(/\d/.test(rest), `${k}: "${v}" states a number; ask for it as a parameter (lib/planFacts.ts)`).toBe(false);
      }
    });
  }
  it("the old promises are gone from every catalogue", () => {
    const all = JSON.stringify([en, es, shellEn, shellEs, playerEn, libEn]);
    for (const bad of ["5 credits", "5 créditos", "1 free every day", "One more free tomorrow", "Uno más gratis mañana", "4K = 2", "on us", "por nuestra cuenta"]) expect(all).not.toContain(bad);
    expect((shellEn as Record<string, string>)["shell.free_soon"]).toBeUndefined();
  });
});

describe("the per-look price list is the server's price_floor_table (R358: whole numbers per started minute, x the ledger scale)", () => {
  it("whiteboard 3, cartoon 2, real 2, recording-led and decks 1, times the production ledger scale", () => {
    const row = (look: string): number => Number(new RegExp(`"${look}":\\s*\\{"mult":\\s*[\\d.]+,\\s*"per_min":\\s*([\\d.]+)`).exec(plansPy)![1]);
    expect(facts.credits_per_minute_by_look).toEqual({ whiteboard: row("whiteboard") * scale, cartoon: row("cartoon") * scale, real: row("real") * scale, recording_and_decks: scale });
    for (const v of Object.values(facts.credits_per_minute_by_look)) expect(Number.isInteger(v)).toBe(true);
  });
});

describe("what the pages say equals the facts", () => {
  it("the free offer states the server's numbers and cadence, in both languages", () => {
    const e = freeOffer("en"), s = freeOffer("es");
    expect(e).toContain(`${facts.free.welcome_credits} credit`);
    expect(s).toContain(`${facts.free.welcome_credits} crédito`);
    if (facts.free.recurring_credits > 0) {
      expect(e).toContain(`${facts.free.recurring_credits} free every ${facts.free.cadence === "weekly" ? "week" : "day"}`);
      expect(s).toContain(`${facts.free.recurring_credits} gratis cada ${facts.free.cadence === "weekly" ? "semana" : "día"}`);
    }
    // the same sentence under every cadence the knobs allow
    expect(freeOffer("en", { ...facts, free: { ...facts.free, cadence: "daily", recurring_credits: 1, welcome_credits: 1 } })).toBe("Each video uses credits. The exact number depends on its length, look and quality, and you see it before you start: you only pay when you say go. New accounts get 1 credit, then 1 free every day.");
    for (const l of ["en", "es"] as const) expect(freeOffer(l)).not.toMatch(/minut/i);   // owner decision 4 Dec 2026: no credits-per-minute rate
    expect(freeOffer("en", { ...facts, free: { ...facts.free, recurring_credits: 0 } })).not.toMatch(/every/);
  });
  it("every marketing string renders with the shared parameters and leaves no placeholder behind", () => {
    for (const l of ["en", "es"] as const) for (const k of Object.keys(en)) {
      if (/^(legal\.|gallery\.seconds|landing\.company|landing\.sample_alt|gallery\.about)/.test(k)) continue;
      expect(translate(k, l, marketingParams(l)), k).not.toMatch(/\{\w+/);
    }
    expect(translate("faq.a_cost", "en", marketingParams("en"))).toContain("uses more credits than the same video in 1080p");   // no ratio in words (lead correction 4 Dec 2026)
    for (const l of ["en", "es", "ko", "ja"] as const) expect(translate("faq.a_cost", l, marketingParams(l))).not.toMatch(/\d\s*(x|×|times|veces|배|倍)/);
    expect(translate("landing.fmt_4k", "en", marketingParams("en"))).toContain(`${facts.max_minutes} minutes`);
    expect(translate("faq.a_photos", "es", marketingParams("es"))).toContain(String(facts.plans.max.attachments_per_video));
  });
});

describe("the app: one sentence about the next free credits, one source for the 4K price", () => {
  const t = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
  const at = Date.UTC(2026, 11, 8, 12) / 1000;
  it("the rail and the Credits page share nextFreeLine", () => {
    expect(nextFreeLine({ unlimited: false, next_daily_at: at, next_free_credits: 4 }, t, "en")).toBe("4 free credits on December 8");
    expect(nextFreeLine({ unlimited: false, next_daily_at: at, next_free_credits: 1 }, t, "en")).toBe("1 free credit on December 8");
    expect(nextFreeLine({ unlimited: false, next_daily_at: at }, t, "en")).toBe("Next free credit: December 8");
    expect(nextFreeLine({ unlimited: true, next_daily_at: at, next_free_credits: 4 }, t, "en")).toBe("");
    expect(nextFreeLine({ unlimited: false, next_daily_at: null }, t, "en")).toBe("");
    expect(nextFreeLine({ unlimited: false, next_daily_at: at, next_free_credits: 4 }, (k, p) => translate(k, "es", p), "es")).toBe("4 créditos gratis el 8 de diciembre");
    const layout = readFileSync(join(__dirname, "../layouts/AppLayout.astro"), "utf8"), page = readFileSync(join(__dirname, "../components/WalletPage.tsx"), "utf8");
    expect(layout).toContain("railCard(w, t, getLocale())");   // R443: the rail card is lib/credits.ts railCard, which uses nextFreeLine for everyone but a Free account with nothing to spend (credits.test.ts)
    expect(page).toContain("nextFreeLine(wallet, t, locale)");
  });
  it("4K = N× comes from capabilities; no answer, no row", () => {
    expect(multiplier4k({ resolutions: [{ id: "1080p", credits_multiplier: 1 }, { id: "2160p", credits_multiplier: 3 }] })).toBe(3);
    expect(multiplier4k({ resolutions: [{ id: "1080p", credits_multiplier: 1 }] })).toBeNull();
    expect(multiplier4k(null)).toBeNull();
    expect(translate("credits.row_4k", "en", { n: 3 })).toBe("4K uses more credits");   // no ratio in words (lead correction 4 Dec 2026)
  });
});
