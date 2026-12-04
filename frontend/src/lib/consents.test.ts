import { describe, expect, it } from "vitest";
import { ConsentsController, consentsResult, giveBody, parseConsents, WORDING } from "./consents";
import type { ConsentKind, ConsentsApi, ConsentsLocal, ConsentsStatus, Result } from "./consents";
import { hasTimeOrPlace } from "./consentsApi";
import { EN, ES } from "../i18n/catalog";

const blk = (granted = false, extra: Record<string, unknown> = {}) => ({ version: 1, granted, at: granted ? "2026-12-01T10:00:00Z" : null, platform: "web", withdrawn_at: null, ...extra });
const raw = (o: Record<string, any> = {}) => ({ photo_meta: blk(), terms: { ...blk(), min_age: 18, accepted: false }, marketing: blk(), privacy_url: "https://videomk.com/privacy", ...o });
const status = (o: Record<string, any> = {}): ConsentsStatus => parseConsents(raw(o))!;
const ok = (o: Record<string, any> = {}): Result => ({ kind: "ok", status: status(o) });

function fake(answers: { status?: Result; give?: Result; withdraw?: Result } = {}) {
  const calls = { status: 0, give: [] as ConsentKind[], withdraw: [] as string[] };
  const api: ConsentsApi = {
    status: async () => { calls.status++; return answers.status ?? ok(); },
    give: async (k) => { calls.give.push(k); return answers.give ?? ok({ [k]: blk(true) }); },
    withdraw: async (k) => { calls.withdraw.push(k); return answers.withdraw ?? ok({ [k]: blk(false, { withdrawn_at: "2026-12-02T10:00:00Z" }) }); },
  };
  return { api, calls };
}
function memory(): ConsentsLocal & { asked: Set<string>; pending: { v: boolean } } {
  const asked = new Set<string>(); const pending = { v: false };
  return { asked, pending, ...{ asked_: 0 }, ...({} as object),
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    ...(({ asked: (u: string | null) => !!u && asked.has(u), markAsked: (u: string | null) => { if (u) asked.add(u); }, termsPending: () => pending.v, setTermsPending: (on: boolean) => { pending.v = on; } }) as any) } as any;
}
const mk = (api: ConsentsApi, local = memory(), host = true) => { const c = new ConsentsController(api, () => "u1", local); if (host) c.attachHost(); return { c, local }; };
const tick = () => new Promise((r) => setTimeout(r, 0));

describe("parsing and defaults", () => {
  it("everything is off for a new account and unknown is off", () => {
    const s = status();
    expect(s.photo_meta.granted).toBe(false); expect(s.marketing.granted).toBe(false); expect(s.terms.granted).toBe(false); expect(s.minAge).toBe(18);
    expect(parseConsents(null)).toBeNull(); expect(parseConsents({ providers: [] })).toBeNull();   // an older server answers the AI status here
    const { c } = mk(fake().api); expect(c.photoMeta).toBe(false); expect(c.marketing).toBe(false);
  });
  it("a date is kept only for a granted block", () => { expect(status({ photo_meta: blk(false, { at: "2026-01-01T00:00:00Z" }) }).photo_meta.at).toBeNull(); });
  it("the PUT bodies carry kind, wording version, platform and (terms only) confirmed", () => {
    expect(giveBody("photo_meta")).toEqual({ kind: "photo_meta", version: WORDING.photo_meta, platform: "web" });
    expect(giveBody("terms")).toEqual({ kind: "terms", version: WORDING.terms, platform: "web", confirmed: true });
    expect(giveBody("marketing")).toMatchObject({ kind: "marketing", platform: "web" });
  });
  it("results", () => {
    expect(consentsResult(200, raw()).kind).toBe("ok"); expect(consentsResult(200, { providers: [] }).kind).toBe("unsupported");
    expect(consentsResult(409, { code: "consent_version" }).kind).toBe("version_changed"); expect(consentsResult(401, {}).kind).toBe("unauthorized"); expect(consentsResult(500, {}).kind).toBe("failed");
  });
});

describe("the first-upload question", () => {
  it("asks once, Allow saves first then resolves true", async () => {
    const { api, calls } = fake(); const { c, local } = mk(api);
    const p = c.askFirstTime(); await tick();
    expect(c.snapshot().asking).toBe(true);
    await c.answer(true);
    expect(await p).toBe(true); expect(calls.give).toEqual(["photo_meta"]); expect(c.photoMeta).toBe(true); expect(c.snapshot().asking).toBe(false);
    expect(local.asked("u1")).toBe(true);
  });
  it("Not now stores nothing on the server, is remembered, and the question does not come again", async () => {
    const { api, calls } = fake(); const { c } = mk(api);
    const p = c.askFirstTime(); await tick();
    await c.answer(false);
    expect(await p).toBe(false); expect(calls.give).toEqual([]); expect(c.photoMeta).toBe(false);
    expect(await c.askFirstTime()).toBe(false); expect(c.snapshot().asking).toBe(false);
  });
  it("a failed save keeps the sheet open with one line, and Not now still works", async () => {
    const { api } = fake({ give: { kind: "network" } }); const { c } = mk(api);
    const p = c.askFirstTime(); await tick();
    await c.answer(true);
    expect(c.snapshot().asking).toBe(true); expect(c.snapshot().phase).toEqual({ kind: "failed", key: "consent.ai_err_network" }); expect(c.photoMeta).toBe(false);
    await c.answer(false); expect(await p).toBe(false);
  });
  it("without a sheet on the page it answers no at once; already allowed it answers yes without asking", async () => {
    expect(await mk(fake().api, memory(), false).c.askFirstTime()).toBe(false);
    const { c } = mk(fake({ status: ok({ photo_meta: blk(true) }) }).api);
    expect(await c.askFirstTime()).toBe(true); expect(c.snapshot().asking).toBe(false);
  });
  it("a person who withdrew is not asked again (Settings is the way back)", async () => {
    const { c } = mk(fake({ status: ok({ photo_meta: blk(false, { withdrawn_at: "2026-12-02T10:00:00Z" }) }) }).api);
    expect(await c.askFirstTime()).toBe(false); expect(c.snapshot().asking).toBe(false);
  });
});

describe("Settings switches and withdrawal", () => {
  it("photo: on then off; marketing: on then off, each through the server", async () => {
    const { api, calls } = fake(); const { c } = mk(api);
    expect(await c.setPhotoMeta(true)).toBe(true); expect(c.photoMeta).toBe(true);
    expect(await c.setPhotoMeta(false)).toBe(true); expect(c.photoMeta).toBe(false);
    expect(await c.setMarketing(true)).toBe(true); expect(c.marketing).toBe(true);
    expect(await c.setMarketing(false)).toBe(true); expect(c.marketing).toBe(false);
    expect(calls.give).toEqual(["photo_meta", "marketing"]); expect(calls.withdraw).toEqual(["photo_meta", "marketing"]);
  });
  it("a failure leaves the switch where it was and says so", async () => {
    const { c } = mk(fake({ give: { kind: "failed" } }).api);
    expect(await c.setMarketing(true)).toBe(false); expect(c.marketing).toBe(false); expect(c.snapshot().phase.kind).toBe("failed");
  });
});

describe("the sign-in line (light clickwrap)", () => {
  it("records the acceptance only for a person who passed the line, once", async () => {
    const { api, calls } = fake(); const { c, local } = mk(api);
    await c.flushTerms(); expect(calls.give).toEqual([]);   // an existing session: nothing recorded, no popup
    local.setTermsPending(true);
    await c.flushTerms(); expect(calls.give).toEqual(["terms"]); expect(local.pending.v).toBe(false);
    await c.flushTerms(); expect(calls.give).toEqual(["terms"]);
  });
  it("stays pending after a network failure so the next page tries again", async () => {
    const { c, local } = mk(fake({ give: { kind: "network" } }).api); local.setTermsPending(true);
    await c.flushTerms(); expect(local.pending.v).toBe(true);
  });
});

describe("detecting time or place data on the device", () => {
  const f = (name: string) => new File([new Uint8Array(4)], name);
  it("a video counts; a picture only when its Exif has a time or a place", async () => {
    const head = async () => new ArrayBuffer(1);
    expect(await hasTimeOrPlace([f("a.mp4")], (x) => x.name.endsWith(".mp4"), head, () => ({}))).toBe(true);
    expect(await hasTimeOrPlace([f("a.jpg")], () => false, head, () => ({}))).toBe(false);
    expect(await hasTimeOrPlace([f("a.jpg")], () => false, head, () => ({ taken: "2026-01-01T10:00:00" }))).toBe(true);
    expect(await hasTimeOrPlace([f("a.jpg")], () => false, head, () => ({ lat: 1, lon: 2 }))).toBe(true);
    expect(await hasTimeOrPlace([f("a.jpg")], () => false, async () => { throw new Error("x"); }, () => ({}))).toBe(false);
  });
});

describe("words", () => {
  it("English and Spanish have the question, the reasons, both buttons, the settings rows and the sign-in line with the age", () => {
    for (const k of ["consent.photo_title", "consent.photo_ask", "consent.photo_why", "consent.photo_not", "consent.photo_works", "consent.photo_allow", "settings.photo_meta", "settings.photo_meta_off", "settings.marketing", "settings.marketing_off", "signin.fine"]) {
      expect(EN[k], k).toBeTruthy(); expect(ES[k], k).toBeTruthy();
    }
    expect(EN["signin.fine"]).toContain("18"); expect(ES["signin.fine"]).toContain("18");
    expect(EN["consent.photo_ask"]).toContain("tell the story day by day"); expect(EN["consent.photo_why"]).toContain("‘Lisbon’ instead of ‘a city’"); expect(WORDING.photo_meta).toBe(2); expect(EN["consent.photo_not"]).toMatch(/never sell/);
  });
});
